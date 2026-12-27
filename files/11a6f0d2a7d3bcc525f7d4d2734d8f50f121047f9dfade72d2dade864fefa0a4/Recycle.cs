// Windows x64 shell bridge for one previously reviewed file. AGPL-3.0-only.
// The input is provided over a private pipe. Never use a permanent deletion API.
using System;
using System.IO;
using System.Text;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

[ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface Item {
    void BindToHandler(IntPtr ctx, IntPtr id, IntPtr iid, IntPtr result);
    void GetParent(out Item parent);
    void GetDisplayName(uint kind, [MarshalAs(UnmanagedType.LPWStr)] out string value);
}
[ComImport, Guid("947AAB5F-0A5C-4C13-B4D6-4BF7836FC9F8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface Operation {
    void Advise(IntPtr sink, out uint cookie);
    void Unadvise(uint cookie);
    void SetOperationFlags(uint flags);
    void SetProgressMessage(IntPtr msg);
    void SetProgressDialog(IntPtr dlg);
    void SetProperties(IntPtr arr);
    void SetOwnerWindow(IntPtr hwnd);
    void ApplyPropertiesToItem(IntPtr item);
    void ApplyPropertiesToItems(IntPtr items);
    void RenameItem(IntPtr item, IntPtr name, IntPtr sink);
    void RenameItems(IntPtr items, IntPtr name);
    void MoveItem(IntPtr item, IntPtr parent, IntPtr name, IntPtr sink);
    void MoveItems(IntPtr items, IntPtr parent);
    void CopyItem(IntPtr item, IntPtr parent, IntPtr name, IntPtr sink);
    void CopyItems(IntPtr items, IntPtr parent);
    void DeleteItem(Item item, [MarshalAs(UnmanagedType.Interface)] Observer sink);
    void DeleteItems(IntPtr items);
    void NewItem(IntPtr parent, uint flags, IntPtr name, IntPtr template, IntPtr sink);
    void PerformOperations();
    [return:MarshalAs(UnmanagedType.Bool)] bool GetAnyOperationsAborted();
}
[ComVisible(true), Guid("04B0F1A7-9490-44BC-96E1-4296A31252E2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface Observer {
    void StartOperations();
    void FinishOperations(int result);
    void PreRenameItem(uint flags,IntPtr item,IntPtr name);
    void PostRenameItem(uint flags,IntPtr item,IntPtr name,int result,IntPtr made);
    void PreMoveItem(uint flags,IntPtr item,IntPtr parent,IntPtr name);
    void PostMoveItem(uint flags,IntPtr item,IntPtr parent,IntPtr name,int result,IntPtr made);
    void PreCopyItem(uint flags,IntPtr item,IntPtr parent,IntPtr name);
    void PostCopyItem(uint flags,IntPtr item,IntPtr parent,IntPtr name,int result,IntPtr made);
    [PreserveSig] int PreDeleteItem(uint flags,IntPtr item);
    void PostDeleteItem(uint flags,IntPtr item,int result,IntPtr made);
    void PreNewItem(uint flags,IntPtr parent,IntPtr name);
    void PostNewItem(uint flags,IntPtr parent,IntPtr name,IntPtr template,uint attrs,int result,IntPtr made);
    void UpdateProgress(uint total,uint done);
    void ResetTimer();
    void PauseTimer();
    void ResumeTimer();
}
[ComVisible(true), ClassInterface(ClassInterfaceType.None)]
public sealed class Guard : Observer {
    [StructLayout(LayoutKind.Sequential)]
    struct Info {
        public uint Attr,CreationLow,CreationHigh,ReadLow,ReadHigh,WriteLow,WriteHigh,Serial,High,Low,Links,IdHigh,IdLow;
    }
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetFileInformationByHandle(SafeFileHandle h,out Info info);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern uint GetFinalPathNameByHandle(SafeFileHandle h,StringBuilder name,uint size,uint flags);
    [DllImport("shell32.dll",CharSet=CharSet.Unicode,PreserveSig=false)]
    static extern void SHCreateItemFromParsingName([MarshalAs(UnmanagedType.LPWStr)]string path,IntPtr ctx,ref Guid iid,
                                                  [MarshalAs(UnmanagedType.Interface)] out Item item);
    readonly string path;
    readonly ulong size,identity,modified;
    bool permitted,completed;
    Guard() {
        path=Encoding.UTF8.GetString(Convert.FromBase64String(Console.ReadLine()));
        size=ulong.Parse(Console.ReadLine());
        identity=ulong.Parse(Console.ReadLine());
        modified=ulong.Parse(Console.ReadLine());
    }
    static ulong Pair(uint hi,uint lo){return ((ulong)hi<<32)|lo;}
    bool Unchanged(){
        if (path.Length<4 || path[1]!=':' || path[2]!='\\' || path!=Path.GetFullPath(path)
            || !File.Exists(path) || new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed) return false;
        using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete)){
            Info info;
            var resolved=new StringBuilder(32768);
            uint n=GetFinalPathNameByHandle(f.SafeFileHandle,resolved,32768,0);
            return n>0 && n<32768 && String.Equals(resolved.ToString(),@"\\?\"+path,StringComparison.OrdinalIgnoreCase)
              && GetFileInformationByHandle(f.SafeFileHandle,out info)
              && (info.Attr & (0x10|0x400|0x4|0x1))==0 && info.Links==1
              && Pair(info.IdHigh,info.IdLow)==identity && Pair(info.High,info.Low)==size
              && Pair(info.WriteHigh,info.WriteLow)==modified;
        }
    }
    public int PreDeleteItem(uint flags,IntPtr item){
        // TSF_DELETE_RECYCLE_IF_POSSIBLE must be present for this specific item.
        try {
            string shown;
            ((Item)Marshal.GetObjectForIUnknown(item)).GetDisplayName(0x80058000,out shown);
            if (!permitted && (flags & 0x80)!=0 && String.Equals(shown,path,StringComparison.OrdinalIgnoreCase) && Unchanged()){
                permitted=true;
                return 0;
            }
        } catch(Exception){}
        return unchecked((int)0x800704C7);
    }
    public void PostDeleteItem(uint flags,IntPtr item,int result,IntPtr made){
        completed=permitted && result>=0 && made!=IntPtr.Zero;
    }
    public void StartOperations(){}
    public void FinishOperations(int result){}
    public void PreRenameItem(uint flags,IntPtr item,IntPtr name){}
    public void PostRenameItem(uint flags,IntPtr item,IntPtr name,int result,IntPtr made){}
    public void PreMoveItem(uint flags,IntPtr item,IntPtr parent,IntPtr name){}
    public void PostMoveItem(uint flags,IntPtr item,IntPtr parent,IntPtr name,int result,IntPtr made){}
    public void PreCopyItem(uint flags,IntPtr item,IntPtr parent,IntPtr name){}
    public void PostCopyItem(uint flags,IntPtr item,IntPtr parent,IntPtr name,int result,IntPtr made){}
    public void PreNewItem(uint flags,IntPtr parent,IntPtr name){}
    public void PostNewItem(uint flags,IntPtr parent,IntPtr name,IntPtr template,uint attrs,int result,IntPtr made){}
    public void UpdateProgress(uint total,uint done){}
    public void ResetTimer(){}
    public void PauseTimer(){}
    public void ResumeTimer(){}
    [STAThread] static int Main(){
        try{
            var guard=new Guard();
            if (!guard.Unchanged())return 2;
            var cls=Type.GetTypeFromCLSID(new Guid("3AD05575-8857-4850-9277-11B85BDB8E09"));
            Operation operation=(Operation)Activator.CreateInstance(cls);
            Item item;
            Guid iid=typeof(Item).GUID;
            SHCreateItemFromParsingName(guard.path,IntPtr.Zero,ref iid,out item);
            // RECYCLEONDELETE, ADDUNDORECORD, EARLYFAILURE, ALLOWUNDO,
            // WANTNUKEWARNING, NOERRORUI, NOCONFIRMMKDIR, SILENT.
            operation.SetOperationFlags(0x80000|0x20000000|0x100000|0x40|0x4000|0x400|0x200|0x4|0x10);
            operation.DeleteItem(item,guard);
            operation.PerformOperations();
            if(operation.GetAnyOperationsAborted() || !guard.permitted)return 3;
            return guard.completed && !File.Exists(guard.path)?0:4;
        }catch(Exception){return 5;}
    }
}
